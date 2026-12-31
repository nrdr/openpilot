#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_5015389597371492192);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_1171301740521054486);
void pose_H_mod_fun(double *state, double *out_8520792694655219489);
void pose_f_fun(double *state, double dt, double *out_6380928529282589424);
void pose_F_fun(double *state, double dt, double *out_5284541205440248080);
void pose_h_4(double *state, double *unused, double *out_8686354161358502720);
void pose_H_4(double *state, double *unused, double *out_912966959140647635);
void pose_h_10(double *state, double *unused, double *out_1519766485933086034);
void pose_H_10(double *state, double *unused, double *out_1539830353336915131);
void pose_h_13(double *state, double *unused, double *out_4490901363076677977);
void pose_H_13(double *state, double *unused, double *out_2299306866191685166);
void pose_h_14(double *state, double *unused, double *out_6156122591604846564);
void pose_H_14(double *state, double *unused, double *out_3050273897198836894);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}